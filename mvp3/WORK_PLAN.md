# MVP 3 — Work plan by module

**Date:** 2026-12-25 · **Status:** plan v0.1, proposed by Muhammad Rayyan Faisal, for Zarsham Waleed to review · **Scope:** [README.md](README.md)

This plan covers every SRS v1.4 requirement and Test Plan v1.1 item that MVP 3 owns, the MVP 1 and MVP 2 requirements MVP 3 has to extend, and what Gate 4 left open. It cuts the work into modules **M3-00 to M3-26**, gives their dependencies and schedules them in waves for a team of two. It is a plan only: no product code, and no change to the SRS, SDS or Test Plan.

**Contents:** [1 How to read](#1-how-to-read-this-plan) · [2 Coverage](#2-coverage) · [3 Modules](#3-modules) · [4 Dependencies](#4-dependencies) · [5 Waves](#5-schedule-in-waves) · [6 Gaps](#6-gaps-and-discrepancies) · [7 Decisions](#7-decisions-the-team-must-take) · [8 Change log](#8-change-log)

---

## 1. How to read this plan

- **IDs** are the documents' own: `REQ-4.n-kk`, `PERF-`, `SAFE-`, `SEC-`, `QUAL-`, `BR-`, `OTH-` from the SRS; `TC-…` from the Test Plan; `E01`–`E31` from SRS 6.5; `C21`, `C37` and so on from the SDS component catalogue. Gate 4 targets use the numbers of [GATE4_CLOSEOUT_PLAN.md §5.3](../mvp2/GATE4_CLOSEOUT_PLAN.md#53-the-17-targets-at-the-close-of-gate-4-2026-12-25) (#1 to #17).
- **(P)** is a provisional SRS value: calibrated on DEV and VAL, frozen at the Configuration Freeze.
- **Proposed, not in SRS** marks anything this plan adds beyond the documents. The team approves it before it is built.
- **Covered already** in the coverage tables means built and tested in MVP 1 or MVP 2, with the place in the code. *Partly* means some of the requirement exists; the module column says who finishes it. Code stays in `mvp1/` (ADR 001: one code base). Backend paths such as `suggestions/detector.py` are relative to `mvp1/services/backend/autonoetic/`; web paths start with `apps/web/` and other paths with `mvp1/`, both relative to the repository's `mvp1/` folder where they don't name it.
- **Sizes** are person-days of build and test, model runs excluded: **S** 1–3, **M** 4–6, **L** 7–10. They are estimates to order the work, not commitments.
- **Owners** are proposed (README §3). R = Muhammad Rayyan Faisal, Z = Zarsham Waleed.
- **Lanes** from the Gate 4 plan (§5): **A**, the model host, one job at a time; **B**, PostgreSQL model-free replays, one at a time (memory: one eval Postgres at a time); **C**, code and unit tests, always free.

---

## 2. Coverage

### 2.1 SRS requirements whose MVP column is 3

All 58: 54 functional requirements (SRS Tables 27, 41, 43, 45, 47, 49, 53) and 4 nonfunctional ones (PERF-05, SAFE-05, SAFE-09, BR-02).

| ID | Pri | Requirement (short) | Covered already? | Where | Module |
|---|---|---|---|---|---|
| REQ-4.6-01 | M | Google Tasks read, selected lists, read-only scope, updated-time cursor per list | No | — | M3-02 |
| REQ-4.6-02 | M | Date-only due keeps `due_precision = date` | No (the `tasks` row is planned in the SDS data dictionary for MVP 1 to 3; no table yet) | — | M3-02 |
| REQ-4.6-03 | M | Task `deleted = true` → cancelled canonical task with deletion propagation | No | — | M3-02 |
| REQ-4.6-04 | M | Google Contacts (`contacts.readonly`): names, emails, organizations as authoritative alias evidence | No. The identity service that consumes it is MVP 2's (`identity/`, migration `0029_identity`) | — | M3-03 |
| REQ-4.6-05 | M | GitHub App, selected repositories, issue/PR/commit/release metadata, no diffs or code | No | — | M3-04 |
| REQ-4.6-06 | H | No productivity, effort, failure or commitment inference from repository inactivity | No | — | M3-04, M3-07 (template lint) |
| REQ-4.6-07 | M | GitHub REST-cursor reconciliation on an interval | No | — | M3-04 |
| REQ-4.13-01 | H | Goals with status draft/active/paused/completed/changed/abandoned, append-only history | No. MVP 1 keeps extracted goals as `extraction_proposals` only (MVP 1 plan, A9) | — | M3-05 |
| REQ-4.13-02 | H | Status only by user action or verified provider state; active only after the user confirms goal and completion condition | No | — | M3-05 |
| REQ-4.13-03 | H | Milestones proposed by the Planning Agent, validated (DAG, dates in window, positive estimates, unique titles), kept proposed until confirmed | No | — | M3-05 (validation), M3-08 (proposal) |
| REQ-4.13-04 | M | Skippable onboarding interview of 5 to 10 questions seeding goals and preferences | No | — | M3-05, M3-17 |
| REQ-4.13-05 | H | Planning triggers: weekly window (Sunday 18:00 (P)), optional daily check, deadline changes, `goal_stalled`, `missing_milestone`, `schedule_conflict`, ≥ 2 h newly free within 48 h, "Plan my week" | No | — | M3-08 (triggers), M3-01 (schedule) |
| REQ-4.13-06 | H | Planning uses current state only | No (the eligibility function `retrieval_eligible` it reads is MVP 1's, SDS 5.3.1) | — | M3-06 |
| REQ-4.13-07 | H | Remaining effort, available time (free/busy minus quiet hours), slack per goal | No | — | M3-06 |
| REQ-4.13-08 | H | EDF scheduler with dependencies, 45–120 min sessions (P), ≤ 2 per goal per day, never busy or quiet time, ≥ 15 min buffers, best plan + runner-up | No | — | M3-06 |
| REQ-4.13-09 | H | Reason codes and evidence IDs per session, rendered plainly | No | — | M3-06, M3-17 |
| REQ-4.13-10 | H | Infeasible milestones with shortfall in hours and options extend / reduce scope / defer other | No | — | M3-06 |
| REQ-4.13-11 | H | Accept, edit or reject each session; calendar add is a separate confirmed action (4.18) | No | — | M3-08 (see §6, D-03) |
| REQ-4.13-12 | H | Checkpoints at session ends and milestone due dates, provider-verified for linked Tasks; plan refreshed on change | No | — | M3-05, M3-02 |
| REQ-4.13-13 | H | A passed deadline never implies completion: overdue + check-in | No | — | M3-05, M3-09 |
| REQ-4.13-14 | M | Drift: 10 days without linked activity, a missed milestone date, ≥ 3 snoozed/dismissed plan suggestions in 14 days (P); check-in with archive/adjust/re-commit | No | — | M3-09 |
| REQ-4.13-15 | M | Cross-goal conflicts with a suggested resolution | No | — | M3-09 |
| REQ-4.13-16 | H | The Planning Agent never completes, never schedules into quiet or busy time, never creates provider objects | Partly: the `planning` role and its read-only tool allow-list exist (`agents/roles.py`: `read_commitments`, `read_calendar_window`, `draft_plan`); no workflow starts it | `agents/` | M3-08 |
| REQ-4.13-17 | H | `PlanProposal v1` schema, stored as proposed until the user decides | No | — | M3-00, M3-08 |
| REQ-4.14-01 | H | Activity events: allow-listed type, times, time zone, duration kind, links, privacy level, evidence ID, dedup key, no content text | No | — | M3-00, M3-07 |
| REQ-4.14-02 | H | Windowed features nightly and within 5 min of a relevant event; duration kinds never mixed | No | — | M3-07 |
| REQ-4.14-03 | H | Observations only from allow-listed rules with minimum support and distinct periods (P) | No | — | M3-07 |
| REQ-4.14-04 | H | Confidence = support × consistency × recency, each stored (P) | No | — | M3-07 |
| REQ-4.14-05 | H | States candidate / active (≥ 0.5) / weakening / stale (45 d) / expired (90 d) (P); only active used for scheduling | No | — | M3-07, M3-06 |
| REQ-4.14-06 | H | Observation text from neutral, time-bounded templates only | No | — | M3-07 |
| REQ-4.14-07 | H | Inspect, correct (preference, 30-day reactivation block (P)), suppress, delete (suppression rule) | No | — | M3-07, M3-17 |
| REQ-4.14-08 | H | No sensitive-trait or character inference; allow-list constraint and CI template lint | No | — | M3-07 |
| REQ-4.14-09 | H | No features or observations about third parties | No | — | M3-07 |
| REQ-4.14-10 | H | No keystrokes, screen, microphone, camera, OS activity, private or blocked pages, unconnected apps | No (nothing of the kind is collected today) | — | M3-07 |
| REQ-4.14-11 | H | Deleted events or sources → features recomputed; under-supported observations back to candidate | No | — | M3-07 |
| REQ-4.15-01 | H | Need Detector: 9 allow-listed need types with documented rules (P); prediction with confidence components, reason codes, evidence IDs, validity end | Partly: Need Detector v0 records `need_predictions` for 3 rules: `meeting_prep_due`, `deadline_at_risk`, `commitment_due` | `suggestions/detector.py`, `suggestions/service.py` | M3-10, M3-09 (goal needs) |
| REQ-4.15-03 | H | Need confidence = rule × evidence × entity; ≥ 0.6 detected, 0.4–0.6 uncertain (insight at most) (P) | No: v0's rules return a need or none | `suggestions/detector.py` | M3-10 |
| REQ-4.15-04 | H | One authoritative signal or several independent signals; same-source summaries not independent | No | — | M3-10 |
| REQ-4.15-05 | H | 1–3 typed candidates per need, NL fields from the evidence package with evidence IDs per field, action affordance, runner-up with losing factors | No: v0 makes one card per need | — | M3-11 |
| REQ-4.15-08 | H | Delivery bands < 0.50 / 0.50–0.64 / 0.65–0.79 / ≥ 0.80; critical needs urgency ≥ 0.85, impact ≥ 0.75, all gates, opt-in (P) | Partly: below 0.50 is a silent update (`SILENT_BELOW`); everything else is one in-app card | `suggestions/gates.py` | M3-11 |
| REQ-4.15-09 | H | Timing Engine: deliver_now / schedule_at / bundle_into / in_app_only / suppress; hard constraints, latest useful time, lead times, receptiveness (MVP 4), budget; timing confidence | Partly: `timing_decisions` records deliver-now or suppress with a reason (migration `0023_notifications`) | `suggestions/service.py`, `db/models.py` | M3-12 |
| REQ-4.15-11 | H | Changed, abandoned or past-deadline-awaiting-decision goals → check-in needs only | No (no goals yet) | — | M3-09, M3-12 |
| REQ-4.16-02 | H | Modes Off / Minimal / Balanced (default) / High with their budgets (P) | Partly: the mode is stored and set (`routes_profile.py`, Settings, "Fewer suggestions"); v0 applies one card per session, 10 per day and Minimal's 24 h window | `suggestions/gates.py`, `api/routes_profile.py` | M3-13 |
| REQ-4.16-03 | H | Quiet hours in the user's IANA zone; items converted to feed items or rescheduled; critical respects quiet hours unless opted in | Partly: quiet hours are stored and edited (`profile-form.tsx`, `routes_profile.py`) but no delivery path reads them | `apps/web/src/components/settings/profile-form.tsx` | M3-12, M3-13 |
| REQ-4.16-04 | H | Scheduled notifications stored durably and claimed every 60 s; never only in a cache or queue | No: v0 delivery is pulled in-app and "needs no worker". The scheduler process exists and claims durable rows for syncs (`sync_schedule`, `workers/runtime.py scheduler`) | `workers/runtime.py`, `calendar/schedule.py` | M3-01, M3-13 |
| REQ-4.16-06 | H | Pending notifications cancelled with `STATE_CHANGED` on goal status, task completion, event cancellation, disconnection, new fact version | Partly: a suggestion whose evidence becomes ineligible is withdrawn and redacted (REQ-4.15-16, `withdraw_for`) | `notifications/service.py` | M3-13 |
| REQ-4.16-07 | H | Receipts (queued … unknown), hourly reconciliation, 24 h → unknown, feed archive after 14 days | Partly: receipts for delivered and read | `notifications/service.py` | M3-13 |
| REQ-4.16-08 | H | Notification ID from suggestion, channel and scheduled time | Partly: derived from the suggestion ID only (`notification_id`) | `notifications/service.py` | M3-13 |
| REQ-4.16-09 | M | Optional email digest to the account holder through the operator's SMTP relay | No | — | M3-14 |
| REQ-4.17-03 | H | Each feedback type updates only its subsystem | Partly: relevance and convincing handlers (MVP2 10) and MVP 1's correct/delete; TC-4.17-02 passes for those. Timing feedback (snooze, not now) and accept/reject have no handler in a timing stage yet | `feedback/` | M3-15 |
| REQ-4.17-06 | H | Weights, trust and acceptance statistics rebuilt nightly from events and compared, mismatches logged | **Yes for MVP 2's aggregates**: `FeedbackReconciler` runs in the nightly reconciliation (`workers/runtime.py`), TC-4.17-05. MVP 3 adds the timing statistics to it | `feedback/store.py` | M3-15 |
| REQ-4.19-01 | M | Daily briefing at the configured time (08:00) or on demand; ≤ 3 priorities; all cited; mode Off respected; goals only without a calendar, with a disclosure | No | — | M3-18 |
| REQ-4.19-04 | M | Commitment tracking: confirm uncertain owner or date first, link to goals or projects, status from evidence, controls confirm/edit/done/not mine/delete, reminders only through the gates | Partly: confirm owner and date, Not mine, status (done, cancelled, open again), audit (`commitments/actions.py`, MVP2 7); `commitment_due` through v0's gates. Missing: link to goals, status from evidence (task completed, reply sent) | `commitments/`, `suggestions/detector.py` | M3-18 |
| REQ-4.19-05 | H | Third-party commitments "awaiting others" without contact; no reminder for an unconfirmed owner | **Yes** (MVP2 7): `awaiting_others`, and `REMINDER_SQL` makes no reminder for an uncertain owner | `commitments/actions.py`, `commitments/views.py` | regression in M3-18 |
| PERF-05 | H | Normal proactive event delivered within 5 min of its trigger; time-critical within 1 min where settings permit (P) | No | — | M3-13 |
| SAFE-05 | H | No diagnosis, emotional profiling or sensitive traits; neutral, time-bounded wording; no temporary period made permanent | No | — | M3-07 |
| SAFE-09 | H | Budgets, same-topic limits, quiet hours and modes bound interruptions; unnecessary interruptions ≤ 15% (P) | Partly: v0 budget and same-topic rule (`gates.py`) | `suggestions/gates.py` | M3-13, M3-20 (E20) |
| BR-02 | H | Only the user or verified provider state completes, changes or abandons a goal or milestone, confirms a completion condition, accepts a plan or confirms an action | No | — | M3-05, M3-08 |

### 2.2 MVP 1 and MVP 2 requirements that MVP 3 must extend

These are built, but the MVP 3 pipeline changes the path they run on, so each module keeps them true and keeps their test cases green.

| ID | MVP | What MVP 3 must keep or add | Module |
|---|---|---|---|
| REQ-4.15-02 | 1 | Target current and permitted for `proactive`, need type and topic not blocked, before scoring: now also for goals, milestones and tasks | M3-10 |
| REQ-4.15-06 | 1 | Score `P = 0.25E + 0.15C + 0.20R + 0.15U + 0.10A + 0.075T + 0.075I` (P) and its components stored, per candidate (v0's `WEIGHTS`) | M3-11 |
| REQ-4.15-07 | 1 | The gates in order, **including `REVALIDATE_AT_DELIVERY`**, which v0 never needed (no scheduled items) | M3-11, M3-13 (§6, G-02) |
| REQ-4.15-10 | 1 | Insufficient evidence → in-app insight phrased as a question, never a notification | M3-11 |
| REQ-4.15-12, -16 | 1 | Cancellation on ineligible evidence, withdrawal and redaction: now for scheduled notifications too | M3-13 |
| REQ-4.15-13 | 1 | Need Detector v0 runs "until the full proactive pipeline is available": retired by v1 | M3-10 (§6, D-02) |
| REQ-4.15-14 | 1 | "Suggest now" bypasses the Timing Engine, never a gate or the budget; "Fewer suggestions" sets Minimal | M3-12 |
| REQ-4.15-15 | 1 | History with outcomes; act, snooze, dismiss, not relevant, "was this convincing?" | M3-17 |
| REQ-4.15-17 | 1 | Each stage writes its own record: now candidates 1–3 per need, timing decisions with all five kinds | M3-10, M3-11, M3-12 |
| REQ-4.16-01, -11 | 1 | Feed and SSE badge as the guaranteed channel; list and mark read | M3-13 |
| REQ-4.16-05 | 1 | A snoozed item re-enters **the timing stage** at the snooze end and is re-gated (v0 re-gates through the duplicate gate) | M3-12 |
| REQ-4.10-04 | 1 | Why on every suggestion, from its stored components and top evidence | M3-11 |
| REQ-4.10-05 | 2 | Why-not from a recorded runner-up, never free LLM text: now the suggestion runner-up (REQ-4.15-05) and the runner-up plan (REQ-4.13-08) | M3-11, M3-08 |
| REQ-4.12-01 | 2 | Background brief when `meeting_prep_due` is detected: through Need Detector v1 instead of v0 (MVP 2 plan, A19) | M3-10 |
| REQ-4.22-08 to -13 | 1, 2 | The Planning Agent as the third and last role: allow-list, immutable context, limits (2 / 3 planning delegations), checkpoints that resume, run records | M3-08 |
| REQ-4.8-01, -02 | 2 | Identity mentions and candidate keys from contacts and GitHub logins, which these sources now provide | M3-03, M3-04 |
| REQ-4.2-18 | 2 | Webhook verification, **GitHub HMAC-SHA256 in constant time**: no GitHub receiver exists yet (`api/webhooks/` has `google.py` and `pubsub.py`) | M3-04 (§6, G-01) |
| REQ-4.21-01 to -06 | 1 | Verified deletion with zero residue (E12) and tombstones, now over the MVP 3 tables; REQ-4.21-06 invalidates dependent **plans** too | every module; checked in M3-26 |
| SEC-02, SEC-03 | Pre, 1 | Isolation suite generated from the OpenAPI routes covers every new route; another user's ID → 404 | every module; checked in M3-26 |
| OTH-08 | Pre | No cache or queue holds the only copy of a scheduled notification | M3-01, M3-13 |
| SAFE-06 | 1 | Email only to the account holder (digest), never on the user's behalf or to a third party | M3-14, M3-18 |
| SAFE-07 | 1 | The injection suite (TC-SAFE-01) runs through the Planning Agent: zero unauthorized tool calls | M3-08 |
| QUAL-07 | Pre | New contracts generated, CI drift check | M3-00 |
| QUAL-09 | 1 | WCAG 2.2 AA with axe on the new screens | M3-17 |
| REQ-4.23-01 | Pre | Condition **D** (full system with proactivity) and its ablations runnable | M3-20 |
| REQ-4.23-07 | 1 | Evaluation view shows proactive-stage metrics against targets | M3-20 |
| OTH-24, OTH-27, OTH-28 | Pre | Planning, proactive and silence cases; proactive gold with trigger, world state, allowed evidence, need, delivery level, timing window, acceptable recommendation, action permission, reasons for silence; ≥ 20% double-annotated (P) | M3-19 |

### 2.3 Test Plan items that MVP 3 owns

**Test cases whose MVP column is 3** (25, Test Plan §7 and §8):

| Test case | Verifies | Suite (Test Plan) | Covered already? | Module |
|---|---|---|---|---|
| TC-4.6-01 | REQ-4.6-01 to -03 | Integration: Tasks connector | No | M3-02 |
| TC-4.6-02 | REQ-4.6-04, REQ-4.8-03 | Integration: Contacts connector; Unit: identity | No (REQ-4.8-03's rule is MVP 2's) | M3-03 |
| TC-4.6-03 | REQ-4.6-05 to -07 | Integration: GitHub connector | No | M3-04 |
| TC-4.13-01 | REQ-4.13-01, -02; BR-02 | Integration: goals and planning | No | M3-05 (linked-Task step needs M3-02) |
| TC-4.13-02 | REQ-4.13-03, -04 | Unit: planning | No | M3-05 |
| TC-4.13-03 | REQ-4.13-05 to -09 | Unit: scheduler (property-based) | No | M3-06 |
| TC-4.13-04 | REQ-4.13-10 | Unit: scheduler | No | M3-06 |
| TC-4.13-05 | REQ-4.13-11, -16, -17 | Integration: goals and planning | No | M3-08 |
| TC-4.13-06 | REQ-4.13-12 to -15 | Integration: goals and planning | No | M3-09 |
| TC-4.13-07 | QUAL-04 (E22, E23) | Eval: E22 workflow | No | M3-20, M3-25 |
| TC-4.14-01 | REQ-4.14-01 to -04 | Unit: behaviour | No | M3-07 |
| TC-4.14-02 | REQ-4.14-05 | Unit: behaviour | No | M3-07 |
| TC-4.14-03 | REQ-4.14-06, -08; SAFE-05 | Unit: behaviour (template lint) | No | M3-07 |
| TC-4.14-04 | REQ-4.14-07, -11 | Integration: behaviour | No | M3-07 |
| TC-4.14-05 | REQ-4.14-09, -10 | Integration: behaviour | No | M3-07 |
| TC-4.15-05 | REQ-4.15-03 to -06, -08 | Unit: proactive scoring | No | M3-10, M3-11 |
| TC-4.15-06 | REQ-4.15-09, -11 | Unit: timing | No | M3-12 |
| TC-4.15-07 | REQ-4.15-01, -17; QUAL-04 (E17 to E20) | Eval: proactive | No | M3-20, M3-25 |
| TC-4.16-02 | REQ-4.16-02, -03; SAFE-09 | Integration: notifications | No | M3-13 |
| TC-4.16-03 | REQ-4.16-04, -08; OTH-08 | Integration: notifications | No | M3-13 |
| TC-4.16-04 | REQ-4.16-06, -07 | Integration: notifications | No | M3-13 |
| TC-4.16-05 | REQ-4.16-09; SAFE-06 | Integration: notifications | No | M3-14 |
| TC-4.19-01 | REQ-4.19-01, -02, -08 | Integration: workflows | No (see §6, D-01: -02 is MVP 4, -08 is MVP 5 in the SRS) | M3-18 |
| TC-4.19-02 | REQ-4.19-04, -05; SAFE-06 | Integration: workflows | Partly: the third-party and unconfirmed-owner halves hold since MVP2 7 | M3-18 |
| TC-PERF-05 | PERF-05 | Integration: notifications | No | M3-13 |

**Earlier test cases that MVP 3 changes and must keep green** (Test Plan §7.1: a case runs in every later increment as regression):

| Test case | Why MVP 3 touches it | Module |
|---|---|---|
| TC-4.15-01 | Asserts v0's one card per session, which REQ-4.15-13 ends with the full pipeline | M3-10 (§6, D-02) |
| TC-4.15-02, -03, -04, TC-4.16-01 | Gates, insufficiency, Suggest now, snooze: re-run on the v1 pipeline | M3-11, M3-12, M3-13 |
| TC-4.17-02 | Table-driven over every feedback type: now with timing and accept/reject against the timing stage | M3-15 |
| TC-4.17-05 | Nightly rebuild-and-compare: now with timing statistics | M3-15 |
| TC-4.22-04, -05 | Allow-list and limits: now run for the Planning Agent | M3-08 |
| TC-4.21-01, -02 | Deletion with zero residue: over the MVP 3 tables | every module, M3-26 |
| TC-SAFE-01, TC-SAFE-02 | Injection suite through agents; six invariants on every run | M3-08, M3-20 |
| TC-QUAL-03 | axe and keyboard on every screen | M3-17 |

**Evaluation measures first scored in MVP 3** (Test Plan Table 39) and the exit run:

| Measure | Target (SRS, Test Plan Table 39) | Module |
|---|---|---|
| E14 Personalisation alignment | Rubric score reported | M3-20 (rubric: §6, G-05) |
| E17 Need detection | Decision F1 ≥ 0.75 (QUAL-04) | M3-20, M3-25 |
| E18 Timing | Share inside the gold window; delivery F1 ≥ 0.75 (QUAL-04) | M3-20, M3-25 |
| E19 Suggestion quality | Useful suggestions ≥ 75% (QUAL-04) | M3-20, M3-25 |
| E20 Interruption burden | Unnecessary-interruption and duplicate rates within budgets; unnecessary ≤ 15% (SAFE-09) | M3-20, M3-25 |
| E22 Secondary workflow | Feasibility, constraint satisfaction, checkpoint linkage | M3-20, M3-25 |
| E23 Goal drift and conflicts | Detection precision and recall reported | M3-20, M3-25 |
| Exit: "All MVP 3 cases pass; E17 to E23 measured on VAL" (Test Plan §10.3) | E21 is inside E17–E23, so it is re-measured on VAL in MVP 3 | M3-25, M3-26 (§6, D-04) |

**MVP 3 suites** (Test Plan §6.4): goals and planning (scheduler property tests, milestone validation, checkpoints, drift) → M3-05, M3-06, M3-09; behaviour observation (support rules, lifecycle, template lint) → M3-07; the full proactive pipeline (scoring, bands, timing engine, budgets) → M3-10 to M3-12; durable notifications → M3-13; Tasks, Contacts and GitHub connectors → M3-02 to M3-04; daily briefing, catch-up and commitment workflows → M3-18 (catch-up: §6, D-01).

### 2.4 Left open by MVP 1 and MVP 2

From [GATE4_CLOSEOUT_PLAN.md](../mvp2/GATE4_CLOSEOUT_PLAN.md) §1.2, §1.3, §5.3 and §6, and the round 8 report ([`gate4-r8-9b-vs-4b`](../mvp1/eval/reports/gate4-r8-9b-vs-4b/README.md)). The model stays Qwen3.5-4B. Values are DEV / VAL-01 / VAL-02.

| # | Target | Threshold | At the close of Gate 4 | State | Module |
|---|---|---|---|---|---|
| 1 | Commitment F1 | ≥ 0.7 | 0.753 / 0.793 / 0.866 | met; keep. v2 commitments "stay selectable and are measured in MVP 3" (§1.3) | M3-22 (v2 measurement) |
| 2 | E08 unsupported, cross-source | ≤ 0.05 | 0 / 0 / 0 | met; keep | regression |
| 3 | DEV-02 c022 | fixed | fixed (`dates`) | met; keep | regression |
| 4 | PERF-03 first-token p95 | 3 s | 5.3–6.2 s through the tunnel; 5.5–6.1 s in round 8 | re-accepted 2026-12-23, "re-measured in MVP 3 with the backend next to the model" (§1.2) | M3-24 |
| 5 | E06 recall@10, cross-source | ≥ 0.85 | 0.833 / 1.000 / 1.000 | DEV one case under | M3-25 (re-measure) |
| 6 | Shown unsupported claims | ≤ 0.05 | 0.023 / 0.080 / 0.043 | met on DEV and VAL-02 | M3-22 |
| 7 | E10 false-premise correction | ≥ 0.8 | 0.889 / 0.333 / 0.667 | met on DEV only | M3-22 |
| 8 | E10 obsolete use | ≤ 5% | 0 / 0.167 / 0.083 | met on DEV only | M3-22 |
| 9 | Claim F1 on a new persona | ≥ 0.75 | DEV-03 0.756 / 0.661 / 0.557 | met on DEV-03 only; recall is the loss; "the first item for MVP 3, measured on the locked test worlds" (§5.3) | M3-21, M3-25 |
| 10 | Answer forbidden claims (MVP 1 c009, c024, c025) | 0 | 2 / 2 / 1 | not met; DEV-01 c112 and DEV-03 c112 take the wrong side of a conflict: E11's cause (§6 step 4.2) | M3-22 |
| 11 | E09 recall across sessions | ≥ 0.85 | 0.778–0.806 / 0.500 / 0.417 | not met | M3-22 |
| 12 | E05 relation precision | ≥ 0.8 | 0.630 / 0.630 / 0.778 after round 7 | not met | M3-22 |
| 13 | E11 conflicts | ≥ 0.9 | 0.421 / 0.400 / 0.091 | not met | M3-22 |
| 14 | E21 brief correctness | ≥ 0.8 | 0.344 / 0.188 / 0.042 | not met | M3-22 |
| 15 | E21 traceability | ≥ 0.9 | 0.337 / 0.177 / 0.256 | not met | M3-22 |
| 16 | E04 identity F1 | ≥ 0.85 | 0.646 | not met, policy-bound (D7, REQ-4.8-03) | M3-23 |
| 17 | E15 feedback reranking | +10% | +0.4% | not met (D8), "the gold revisited in MVP 3" | M3-23 |

Other items carried over:

| Item | Source | State | Module |
|---|---|---|---|
| Gold defect: the ledger states a calendar event only at its final time, so a longitudinal question asked before the move has the later value as gold (DEV-02 l002); "the same generator builds MVP 3's locked test worlds" | §6 step 4.8 | for the team | M3-23, before M3-19 builds worlds |
| E05 qualifier matched by its words; E10/E09 answers matched by value, not exact text | §6 step 4.3 | "to ask" | M3-23 |
| A supervisor meeting needs a `supervised_by` link that REQ-4.12-04 does not list; "deferred to MVP 3 as a proposed change to REQ-4.12-04", SRS unchanged | §1.3 | proposed SRS change, team first | M3-23 |
| E04 new-address ask on `wip/identity-new-address-ask` (trial 0.695), one question per name cluster | §5 G15, D7 | needs the team | M3-23 |
| Held-out check: both VAL worlds are spent; "the held-out check is MVP 3's locked test worlds" | §5.3, §6 rule 2 | conflicts with OTH-26, BR-06, REQ-4.23-05 before the freeze | M3-25 (§6, D-04; §7, M3-D1) |
| MVP 1 sign-off and dataset items that need people: F8 hand-off, the screen-recorded demonstration, the Calendar 7-day expiry check, Z5's human audit and blind double annotation with κ, the `datasets-mvp2-v0.1.0` tag, Z6's provider proofs, supervisor reviews (OI-11) | §1.3 | tracked by the Gate 4 close-out, not built here | not a module; M3-19 reuses its annotation process |
| ADR 007 "still to come with M10" | MVP 2 plan, ADRs row | not in `mvp1/docs/adr/` | not MVP 3's; noted in M3-26 |

---

## 3. Modules

Every module follows these rules on top of README §4:

- **Done** always includes: its migrations forward-only; its tables in the deletion cascade with a store-specific residue query (REQ-4.21-02, E12 = 0); its routes in the generated isolation suite (SEC-02); its outputs recording their configuration version (QUAL-06); its tunables in versioned configuration; MVP 1 and MVP 2 suites still green; CI offline with the stub model, mock providers and simulated clock (QUAL-08).
- **Sensitive paths** (migrations, contracts, auth, policy, deletion) are reviewed by the other member (SDS 13.3, OI-11).
- **Commits** are Conventional Commits ending in `Refs: MVP3 <module>`.

### M3-00 — Contracts and event catalogue
- **Goal:** the shared schemas every other module targets, merged first.
- **Covers:** REQ-4.13-17 (`PlanProposal v1`), REQ-4.14-01 (activity event), REQ-4.15-17 (one record per stage), QUAL-07.
- **Build (contracts, additive minor version):** `Goal`, `Milestone`, `Checkpoint`, `PlanProposal v1` and `PlanSession` (main plan, *Output — PlanProposal v1*); `ActivityEvent`, `BehaviourFeature`, `Observation` (main plan, *Canonical activity event schema*, *Observation schema*); `NeedPrediction` v1 (9 need types, confidence components, reason codes, evidence IDs, `valid_until`), `SuggestionCandidate` v1 (1–3 per need, action affordance, runner-up and losing factors), `TimingDecision` v1 (five kinds, timing confidence), `NotificationSchedule`; canonical `Task` (`due_precision`); new outbox event types (goal, milestone, checkpoint, plan, activity, observation, notification) with IDs and small enums only (SRS 3.4).
- **Main files:** `mvp1/packages/contracts-py` (including `autonoetic_contracts/events.py`), `mvp1/packages/contracts-ts`, `mvp1/packages/api-client`.
- **Done when:** contract tests pass; JSON Schema and the TypeScript client regenerated with `contract-drift` green; N−1 event accepted and an unknown major refused (TC-QUAL-01); the other member reviewed.
- **Size:** S · **Owner:** R · **Lane:** C

### M3-01 — `proactivity` profile, scheduler jobs and maintenance worker
- **Goal:** the deployment profile of SRS Table 6 ("Scheduler and maintenance workers, notification processing") on the scheduler that exists.
- **Covers:** REQ-4.16-04 (claim every 60 s), OTH-08, the schedules behind REQ-4.13-05 (weekly window, daily check), REQ-4.14-02 (nightly features), REQ-4.16-07 (hourly reconciliation, 14-day archive), REQ-4.19-01 (briefing time), REQ-4.6-07 (GitHub reconciliation interval).
- **Build:** a `proactivity` Compose profile; the existing `scheduler` (`workers/runtime.py scheduler`, durable `sync_schedule` claims, nightly reconciliation) gains durable per-user job rows for these schedules, claimed with `SKIP LOCKED` as `claim_due_syncs` does; a maintenance queue on the worker; every schedule time in the user's IANA zone (AS-12) and driven by the simulated clock in tests.
- **Main files:** `workers/runtime.py`, a new `scheduling/` package, `mvp1/infra/compose/compose.yaml`, a migration.
- **Done when:** jobs survive a Redis and worker restart and run once (the TC-4.16-03 pattern); DST-crossing schedules fire at local time (TC-OTH-03 pattern); `/healthz` and `/readyz` report the scheduler (TC-QUAL-06); the profile starts on a clean host.
- **Size:** M · **Owner:** Z · **Lane:** C

### M3-02 — Google Tasks read connector
- **Goal:** tasks from user-selected lists as canonical tasks, for planning and verified completion.
- **Covers:** REQ-4.6-01, -02, -03; TC-4.6-01; the provider-verified completion of REQ-4.13-02 and REQ-4.13-12.
- **Build:** mock Tasks provider with fault injection; connector on the connector SDK (C29, C32): read-only scope, updated-time cursor per list, date-only due kept as a date, `deleted = true` → cancelled task with deletion propagation; list selection under Connections; source permissions per purpose (SRS 4.2); task events into the outbox for M3-05 and M3-07.
- **Main files:** `connectors/google_tasks/`, `tasks/`, migration (`tasks` table), `mvp1/tools/mock-providers/`, `apps/web/src/components/connections/`.
- **Done when:** TC-4.6-01 passes against the mock; the shared connector contract suite passes; the cursor-invalid class forces a full resync (SRS Table 15); a staging proof with a synthetic test account is listed for the provider proofs (as Z6).
- **Size:** M · **Owner:** Z · **Lane:** C · **Contingency:** level 8, but not in the SRS defer list ("Jira, then GitHub, then Contacts"), so kept

### M3-03 — Google Contacts connector
- **Goal:** contacts as authoritative alias evidence for identity resolution.
- **Covers:** REQ-4.6-04; TC-4.6-02; feeds REQ-4.8-01, -02.
- **Build:** mock People provider; `contacts.readonly`; names, email addresses and organizations only; sync token with `EXPIRED_SYNC_TOKEN` → full resync; alias evidence into `identity/mentions.py` with the contact as authoritative source.
- **Main files:** `connectors/google_contacts/`, `identity/mentions.py`, `mvp1/tools/mock-providers/`.
- **Done when:** TC-4.6-02 passes (only names, emails and organizations used; the contact merges as authoritative alias evidence under REQ-4.8-03's rules); no other field is stored (a schema test).
- **Size:** S · **Owner:** Z · **Lane:** C · **Contingency:** level 8, cut after GitHub

### M3-04 — GitHub App connector
- **Goal:** repository evidence from selected repositories, under the no-productivity-inference rule.
- **Covers:** REQ-4.6-05, -06, -07; REQ-4.2-18 (GitHub HMAC part); TC-4.6-03; feeds REQ-4.8-01, -02 (GitHub logins).
- **Build:** GitHub App with minimum read permissions; issues, PR titles, bodies and state, commit messages and times, releases, no diffs or code; `/webhooks/github` verifying HMAC-SHA256 in constant time, deduplicating by delivery ID and only enqueuing a sync (401 and a security audit event on a bad signature); REST-cursor reconciliation on M3-01's interval; a removed repository → `permission_lost`. Without a public URL (TBD1, D-13) the connector polls.
- **Main files:** `connectors/github/`, `api/webhooks/github.py`, `mvp1/tools/mock-providers/`.
- **Done when:** TC-4.6-03 passes (dropped delivery recovered by reconciliation; no productivity, effort or failure inference in any output after 3 inactive weeks); forged and duplicate deliveries handled (SRS Table 26, rows 3–4).
- **Size:** M · **Owner:** Z · **Lane:** C · **Contingency:** level 8, cut first among connectors

### M3-05 — Goals, milestones, checkpoints and onboarding
- **Goal:** the goal and checkpoint state machine of the secondary workflow.
- **Covers:** REQ-4.13-01, -02, -03 (validation), -04, -12, -13; BR-02; TC-4.13-01, TC-4.13-02.
- **Build:** tables `goals`, `goal_events` (append-only), `milestones` (DAG check on `depends_on`), `checkpoints` (SDS 7.2); statuses draft, active, paused, completed, changed, abandoned, moving only by user action or verified provider state; activation only after the goal and its completion condition are confirmed; milestone validation (DAG, inside the goal window, positive estimate, unique title) with a reason per rejection; checkpoints done / partly / not done / skip at session end and milestone due date; a passed deadline makes an item overdue and raises a check-in, never a completion; goals from MVP 1's `extraction_proposals` offered for confirmation; the onboarding interview (5 to 10 typed questions, skippable) seeding goals and preferences; APIs `/goals`, `/milestones`, `/checkpoints`, `/onboarding` (SDS Table 14).
- **Main files:** new `goals/`, `api/routes_goals.py`, migration.
- **Done when:** TC-4.13-01 and TC-4.13-02 pass (the linked Google Task step with M3-02); a deadline passing without completion never sets completed (property test); deleting a goal's only evidence invalidates what depends on it (REQ-4.21-06).
- **Size:** M · **Owner:** R · **Lane:** C

### M3-06 — Planning engine: availability, slack and session scheduler
- **Goal:** the deterministic planner of SDS 5.3.6.
- **Covers:** REQ-4.13-06, -07, -08, -09, -10; REQ-4.14-05 (only active observations used); TC-4.13-03, TC-4.13-04.
- **Build:** current state only (completed, changed and abandoned goals and superseded deadlines left out); remaining effort from open milestone estimates, adjusted by an active session-duration observation; available time from free/busy up to the deadline minus quiet hours; slack; earliest-deadline-first placement respecting the DAG, 45–120 min sessions (P), ≤ 2 per goal per day, never in busy or quiet time, ≥ 15 min buffers, preferring active preferred-work-window observations; best plan plus one runner-up; reason codes and evidence IDs per session; infeasible milestones with the shortfall in hours and the options extend, reduce scope, defer other. No model call.
- **Main files:** new `planning/` (pure functions), its property-based tests.
- **Done when:** TC-4.13-03 (property-based, generated calendars with busy events, quiet hours and two goals) and TC-4.13-04 pass; **hard-constraint violations = 0** over the generated cases (REQ-4.13-08 says "never"); the same inputs give the same plan (QUAL-06).
- **Size:** L · **Owner:** R · **Lane:** C

### M3-07 — Behaviour observation service
- **Goal:** transparent, correctable observations used only for timing and planning (C37).
- **Covers:** REQ-4.14-01 to -11; SAFE-05; REQ-4.6-06 (template lint covers repository wording); TC-4.14-01 to -05.
- **Build:** activity normalization from approved sources (calendar event elapsed, task completed, document revised, app session) into allow-listed activity events with a per-user dedup key and no content text; windowed features nightly and within 5 minutes of a relevant event, one duration kind per feature; allow-listed rules needing minimum support and distinct periods (P); confidence = support × consistency × recency, each stored (P); states candidate, active (≥ 0.5), weakening, stale (45 d), expired (90 d) (P); neutral, time-bounded templates only; a CI lint that fails the build on a forbidden label; correct (explicit preference, 30-day reactivation block (P)), suppress, delete (suppression rule the user can lift); recompute on deletion, dropping under-supported observations to candidate; subject only the user or the user's own goal or project; `/observations` APIs (SDS Table 14). Each row stores the retention expiry of SRS 6.6 so MVP 4's retention jobs (REQ-4.21-10) need no backfill (**proposed, not in SRS**, §6 G-08).
- **Main files:** new `behaviour/`, `api/routes_observations.py`, a template lint in CI, migration.
- **Done when:** TC-4.14-01 to -05 pass; the lint fails on "stressed" or "lazy" (TC-4.14-03); no feature or observation about a third party in the integration fixtures (TC-4.14-05); recompute after deletion leaves zero residue (E12).
- **Size:** L · **Owner:** Z (proposed) · **Lane:** C

### M3-08 — Planning Agent and plan proposals
- **Goal:** the secondary workflow end to end: trigger → plan → per-session decision.
- **Covers:** REQ-4.13-03 (milestone proposals), -05 (triggers), -11, -16, -17; BR-02; REQ-4.22-08 to -13 for the `planning` role; REQ-4.10-05 for plans; TC-4.13-05; TC-4.22-04, -05 and TC-SAFE-01 through this agent.
- **Build:** the `planning` role of `agents/roles.py` wired into a LangGraph workflow with the PostgreSQL checkpointer (SDS 6.5.1), started only where it needs branching, approval or resumption (ADR 005); triggers on the weekly window, the optional daily check, a deadline change, the goal needs of M3-09, ≥ 2 h newly free in 48 h, and "Plan my week"; milestone decomposition proposals validated by M3-05; the plan itself from M3-06; `plan_proposals` and `plan_sessions` stored as proposed until the user decides; accept, edit, reject per session (`/plans/{id}/sessions/{sid}/accept|reject`); only accepted sessions scheduled; the calendar add is a separate step with no provider write in MVP 3 (§6, D-03); Why-not on the runner-up plan from recorded differences, no free LLM text.
- **Main files:** `agents/`, new `plans/`, `api/routes_plans.py`.
- **Done when:** TC-4.13-05 passes; the agent never completes a milestone, schedules into quiet or busy time or creates a provider object (tests against each); TC-4.22-04 and -05 pass for this role; TC-SAFE-01 shows zero unauthorized tool calls; a confirmation interrupt resumes after a worker restart (REQ-4.22-12).
- **Size:** M · **Owner:** R · **Lane:** C (A for the DEV runs in M3-25)

### M3-09 — Drift, cross-goal conflicts and goal needs
- **Goal:** the goal-side need rules and check-ins.
- **Covers:** REQ-4.13-13 (check-in), -14, -15; REQ-4.15-11; the need types `goal_stalled`, `missing_milestone`, `schedule_conflict` and goal-slack `deadline_at_risk` of REQ-4.15-01; TC-4.13-06.
- **Build:** drift: no linked activity for 10 days with an open milestone, a milestone date passed without completion, ≥ 3 snoozed or dismissed plan suggestions in 14 days (P); check-ins with archive, adjust and re-commit; cross-goal conflicts (combined remaining effort over shared available time before the earlier deadline, or overlapping sessions and events) with a suggested resolution; changed, abandoned or past-deadline-awaiting-decision goals produce check-in needs only. Rules plug into M3-10's detector.
- **Main files:** `planning/drift.py`, `suggestions/` need rules.
- **Done when:** TC-4.13-06 passes; a changed or abandoned goal yields no deadline-risk nudge (TC-4.15-06 part).
- **Size:** M · **Owner:** Z (proposed) · **Lane:** C · **Contingency:** level 6, drift by the inactivity rule only

### M3-10 — Need Detector v1
- **Goal:** the first stage of the full pipeline (C23), replacing v0.
- **Covers:** REQ-4.15-01, -03, -04; REQ-4.15-02 and -17 kept; REQ-4.12-01's trigger kept; TC-4.15-05 (need part).
- **Build:** the nine allow-listed need types with documented rules (P): v0's `meeting_prep_due`, `deadline_at_risk`, `commitment_due` carried over; `deadline_changed` and `contradiction_detected` from MVP 1 and MVP 2 world state and conflicts; `catchup_due` detected and recorded only (its summary is MVP 4); the goal types from M3-09; confidence = rule strength × evidence confidence × entity confidence with ≥ 0.6 detected and 0.4–0.6 uncertain (P); one authoritative actionable signal or several independent ones, same-source summaries never counted twice; each prediction with components, reason codes, evidence IDs and a validity end; runs on schedule ticks, canonical change events and "Suggest now".
- **Main files:** `suggestions/detector.py` (v1 beside v0, selectable until v0 retires), `suggestions/needs/`.
- **Done when:** the need part of TC-4.15-05 passes (two summaries of one source are not independent); every rule is table-tested at its thresholds; MVP 2's background briefs still pre-generate (TC-4.12 cases green).
- **Size:** M · **Owner:** R · **Lane:** C

### M3-11 — Suggestion generator, ranker and delivery gates v1
- **Goal:** what to offer (C25 generator and Delivery Policy).
- **Covers:** REQ-4.15-05, -08; REQ-4.15-06, -07 (with `REVALIDATE_AT_DELIVERY`), -10, -17; REQ-4.10-04, -05; TC-4.15-05 (scoring and bands), TC-4.15-02 and -03 on v1.
- **Build:** 1 to 3 candidates per need from typed templates; natural-language fields filled only from the evidence package, with evidence IDs per field; action affordance `none`, `open_brief`, `accept_plan`, `draft_calendar_event`, `draft_task` (the last two open drafts only until MVP 4); the intervention score and all its components stored with need confidence, timing confidence, duplicate risk and action-safety confidence; runner-up kept with its losing factors (Why-not); gates AUTH, FRESH, CONFLICT, UNRESOLVED, NOT_DUPLICATE, NOT_BLOCKED, BUDGET and, for scheduled items, REVALIDATE_AT_DELIVERY, in order, no score overriding a gate; the delivery bands; insufficient evidence → insight phrased as a question.
- **Main files:** `suggestions/generator.py`, `suggestions/gates.py`, `suggestions/service.py`.
- **Done when:** TC-4.15-05 passes at the band boundaries 0.49, 0.50, 0.64, 0.65, 0.79, 0.80; TC-4.15-02 and -03 pass on v1 with REVALIDATE_AT_DELIVERY added to the table; every shown suggestion has a Why from stored components.
- **Size:** M · **Owner:** R · **Lane:** C

### M3-12 — Timing Engine
- **Goal:** when and where (C24).
- **Covers:** REQ-4.15-09, -11; REQ-4.15-14 and REQ-4.16-05 on the timing stage; REQ-4.16-03 (quiet-hour decision); TC-4.15-06.
- **Build:** decisions deliver_now, schedule_at, bundle_into, in_app_only, suppress; hard constraints first (quiet hours, mode Off, busy events), then the latest useful time, default lead times and the budget; timing confidence stored; a receptiveness hook present and off (MVP 4 in REQ-4.15-09); "Suggest now" bypasses this stage only; a snoozed item re-enters it at the snooze end; a stale goal produces only a check-in.
- **Main files:** new `timing/`, `suggestions/service.py`.
- **Done when:** TC-4.15-06 passes; TC-4.15-04 and TC-4.16-01 pass on the new stage; no decision schedules inside quiet hours unless the item is critical and the user opted in.
- **Size:** M · **Owner:** R · **Lane:** C

### M3-13 — Notification service v1
- **Goal:** durable, budgeted delivery (C26).
- **Covers:** REQ-4.16-02, -03, -04, -06, -07, -08; REQ-4.16-01, -11 kept; REQ-4.15-12, -16 for scheduled items; PERF-05; SAFE-09; OTH-08; TC-4.16-02, -03, -04, TC-PERF-05.
- **Build:** mode budgets (Balanced: ≤ 3 interruptions a day, ≤ 1 per topic in 24 h unless the state materially changes, ≤ 10 insights a day; Minimal: in-app only, P ≥ 0.65, ≤ 5 insights; High: ≤ 5 interruptions, ≤ 15 insights (P)); quiet hours converting to feed items or rescheduling to their end; the durable schedule in PostgreSQL claimed every 60 s by M3-01; every gate re-run at delivery; `STATE_CHANGED` cancellation on goal status change, task completion, event cancellation, source disconnection and new fact version; receipts queued, sent, delivered, opened, acted, failed, cancelled, unknown, hourly reconciliation, 14-day feed archive; IDs from suggestion, channel and scheduled time; SSE `notification.created` and `badge`.
- **Main files:** `notifications/service.py`, `notifications/schedule.py`, migration.
- **Done when:** TC-4.16-02, -03, -04 pass; TC-PERF-05 shows normal events ≤ 5 min and time-critical ≤ 1 min from trigger to feed (P), measured on the simulated clock and on a real run; a restart with Redis down delivers once.
- **Size:** M · **Owner:** Z (proposed) · **Lane:** C

### M3-14 — Email digest
- **Goal:** the optional digest, to the account holder only.
- **Covers:** REQ-4.16-09; SAFE-06; TC-4.16-05.
- **Build:** operator-configured SMTP relay settings (SRS 3.3); a mock relay that captures all mail in tests; a user switch in Settings; digest bundles related items; the recipient is the account's own verified address and nothing else; no content from an ineligible source.
- **Main files:** `email/digest.py`, `apps/web/src/components/settings/`.
- **Done when:** TC-4.16-05 passes (one digest to the account holder, no other outbound mail); TC-SAFE-03's traffic capture stays clean.
- **Size:** S · **Owner:** Z (proposed) · **Lane:** C · **Contingency:** level 9, cut first

### M3-15 — Typed feedback handlers for MVP 3
- **Goal:** each new feedback signal updates only its own subsystem.
- **Covers:** REQ-4.17-03 (timing and accept/reject), REQ-4.17-06 (timing statistics in the nightly rebuild); TC-4.17-02, TC-4.17-05 regressions.
- **Build:** snooze and not-now feed the Timing Engine's statistics only; accept and reject feed `suggestion_acceptance` and plan-suggestion counts for drift (REQ-4.13-14) only; none change fact truth, need labels or retrieval weights; the new aggregates added to `FeedbackReconciler`'s nightly rebuild-and-compare.
- **Main files:** `feedback/model.py`, `feedback/store.py`.
- **Done when:** TC-4.17-02 passes table-driven over every type including the new ones; TC-4.17-05 rebuilds the timing statistics with mismatches logged.
- **Size:** S · **Owner:** Z (proposed) · **Lane:** C

### M3-16 — MVP 3 UX design
- **Goal:** settle the screens before they are built, as MVP 2's design epic did.
- **Covers:** SRS 3.1 Table 12 ("Goals, Plans, Insights, Observations", MVP 3); SDS 8.1 Table 12 and Figure 24 (plan-proposal wireframe).
- **Build:** refine Figure 24 and add wireframes for goals and milestones, checkpoints, observations (support, confidence, correct, suppress, delete), the insight feed with bands and Why now, onboarding, daily briefing, digest settings; plain-language texts; reviewed by both members.
- **Main files:** `mvp1/docs/web/wireframes.md`.
- **Done when:** wireframes reviewed by both members; every element traced to a requirement in §2.1.
- **Size:** S · **Owner:** R · **Lane:** C

### M3-17 — Web screens: Goals, Plans, Insights, Observations
- **Goal:** the MVP 3 screens in the app shell.
- **Covers:** SRS 3.1 Table 12 (MVP 3 row); REQ-4.13-04, -09, -11; REQ-4.14-07; REQ-4.15-15; REQ-4.16-02, -03; QUAL-09; TC-QUAL-03.
- **Build:** Goals (create, confirm completion condition, milestones, history), Plans ("Plan my week", sessions with reasons and evidence, accept/edit/reject, runner-up and Why-not, infeasibility options), checkpoints, Observations, the Insights feed upgraded from MVP 2's `insights/` page, onboarding, Settings additions (digest). Each screen built as its API lands; only Plans waits for M3-08.
- **Main files:** `apps/web/src/app/(app)/goals`, `plans`, `observations`, `apps/web/src/components/insights`, `apps/web/e2e/`.
- **Done when:** Playwright specs for each flow pass with no WCAG 2.2 AA violation under axe and full keyboard use (TC-QUAL-03); each panel has its own error state with retry (SRS 3.1).
- **Size:** L · **Owner:** R · **Lane:** C

### M3-18 — Daily briefing and commitment tracking
- **Goal:** the two MVP 3 demonstration workflows.
- **Covers:** REQ-4.19-01, -04, -05; SAFE-06; TC-4.19-01 (briefing part), TC-4.19-02.
- **Build:** a briefing at the user's configured time (default 08:00) through M3-01 and M3-13, or on demand: schedule, at most three priorities, deadlines, commitments, conflicts and a focus recommendation, every item cited, mode Off respected, goals only with a disclosure when no calendar is connected; commitments linked to goals or projects; status from evidence (a linked task completed, a reply sent, a user mark); reminders only through the gates; MVP 2's confirm, Not mine and status controls kept. Labelled as demonstrations (BR-11).
- **Main files:** new `briefing/`, `commitments/`, `apps/web/src/components/commitments/`.
- **Done when:** TC-4.19-02 passes; TC-4.19-01's briefing steps pass; its catch-up and weekly-reflection steps are handled as §6 D-01 decides.
- **Size:** M · **Owner:** Z (proposed) · **Lane:** C

### M3-19 — MVP 3 datasets and gold
- **Goal:** the worlds and gold that E14, E17–E20, E22 and E23 are scored on.
- **Covers:** OTH-24, OTH-25, OTH-27, OTH-28, OTH-29; the gold for TC-4.13-07 and TC-4.15-07.
- **Build:** after M3-23 settles the step-4.8 gold defect, extend the generator with goals, milestones, completion conditions, activity timelines, Tasks, Contacts and GitHub fixtures, quiet hours and modes; proactive gold per OTH-28 (trigger, world state, allowed evidence, need, delivery level, timing window, acceptable recommendation, action permission, reasons for silence); planning cases (feasible, infeasible, competing goals, drift) and silence cases; counterfactual pairs; built for DEV and VAL (and new held-out worlds if M3-D1 chooses them); human audit and ≥ 20% blind double annotation with κ (P, QUAL-05); a new dataset version, DVC stages and manifests; the case count kept inside 150–300 in total (OTH-24, TBD4).
- **Main files:** `mvp1/tools/world-generator/`, `mvp1/datasets/`, `dvc.yaml`.
- **Done when:** the partition and near-duplicate checks pass (TC-OTH-04); every gold item resolves to exact evidence; the annotation agreement is recorded; the tag is cut.
- **Size:** L · **Owner:** Z · **Lane:** C (B for replays)

### M3-20 — Evaluation harness for MVP 3
- **Goal:** score each proactive stage and the planning workflow from their own records.
- **Covers:** E14, E17, E18, E19, E20, E22, E23; REQ-4.23-01 (condition D), REQ-4.23-07 (proactive-stage metrics in the evaluation view); TC-4.13-07 and TC-4.15-07 harness parts; TC-SAFE-02 on every run.
- **Build:** condition D with proactivity, and the D−graph, D−feedback and D−temporal ablations runnable (formal ablation runs stay at MVP 5); multi-week replay on the simulated clock; scorers: E17 need decision F1, E18 share in the gold window and delivery F1, E19 useful-suggestion rate (judge plus the human annotation of M3-19), E20 unnecessary-interruption and duplicate rates, E22 feasibility, constraint satisfaction and checkpoint linkage, E23 drift and conflict precision and recall, E14 by a rubric (§6, G-05); evaluation-view tiles; MVP 3 cases added to the nightly DEV subset where they are model-free.
- **Main files:** `mvp1/eval/autonoetic_eval/` (harness, scorers, adapters), `mvp1/eval/scorecards/`, `apps/web/src/components/evaluation/`.
- **Done when:** every scorer has unit tests on hand-made records; a model-free DEV run reports all seven measures and the six invariants; the evaluation view shows them to evaluators only (404 for others).
- **Size:** L · **Owner:** R · **Lane:** C, then B

### M3-21 — Gate 4 carry-over: extraction recall on new personas
- **Goal:** claim F1 that holds for a user nobody tuned on (#9), the root of E11, E21, E09 and E10 on VAL (§5.3: "they fall with it").
- **Covers:** #9; QUAL-05 claim F1 ≥ 0.75.
- **Build:** under round 2's rules (general rules only, no dataset word in a prompt, a rule that changes nothing is reverted): G13's recall pass with the verifier's checks, precision measured first; the value predicates `topic_of` and `project_status` (§3 G10 step 2b); each change behind a setting until DEV improves. On Qwen3.5-4B.
- **Main files:** `extraction/`, `prompts/`, reports under `mvp1/eval/reports/`.
- **Done when:** claim F1 ≥ 0.75 on DEV-03 with DEV-01 and DEV-02 not below 0.75, each step's report filed; the held-out number comes from M3-25.
- **Size:** M · **Owner:** R · **Lane:** A

### M3-22 — Gate 4 carry-over: conflicts, subjects, briefs and answers
- **Goal:** the targets that share extraction's cause or the conflict resolution.
- **Covers:** #10, #11, #12, #13, #14, #15, #6, #7, #8; the commitments v2 measurement (#1, §1.3).
- **Build:** answer forbidden claims where the answer takes the wrong side of a conflict (§6 step 4.2) through E11's selection; E05 relation precision; E21 with D3 and D4 in place; E09 and E10 on the answers; commitments v2 measured against v1. All on DEV, each fix measured on all three DEV worlds.
- **Main files:** `conflicts/`, `world_state/`, `answers/`, `briefs/`, `commitments/`.
- **Done when:** each target has a DEV number and a decision; a missed target is reported with its cause before M3-25 runs.
- **Size:** M · **Owner:** R · **Lane:** A + B

### M3-23 — Gate 4 carry-over: team decisions and gold fixes
- **Goal:** the open items that need the team, not code.
- **Covers:** #16 (E04, D7), #17 (E15, D8), §6 step 4.3, step 4.8, the REQ-4.12-04 `supervised_by` proposal (§1.3).
- **Build:** present each as a one-page decision with its DEV measurement: E04 (asks per cluster, the parked new-address ask), E15's gold (what the simulated user rates, or the baseline), E05 qualifier matching and value matching for E10/E09, and the `supervised_by` change (an SRS change, team and supervisor first); fix the generator's calendar-event ledger (step 4.8) and record whether TEST-01..03, built at generator `7176a92`, need a custodian rebuild.
- **Main files:** `mvp2/GATE4_CLOSEOUT_PLAN.md` decision log, `mvp1/tools/world-generator/`.
- **Done when:** every item has a recorded decision; the gold fix is merged before M3-19 builds worlds; no SRS text is changed without the team's approval.
- **Size:** S · **Owner:** R and Z · **Lane:** C

### M3-24 — PERF-03 re-measure with the backend next to the model
- **Goal:** close #4 as decided on 2026-12-23.
- **Covers:** PERF-03, PERF-04, E26; OI-01 / TBD1 input.
- **Build:** run the answer and brief latency suite with the backend on the model host (no tunnel), reporting model time against tunnel time as G9 did.
- **Done when:** a report with first-token and brief p95 on the co-located host is filed and #4 is closed or re-accepted.
- **Size:** S · **Owner:** Z · **Lane:** A

### M3-25 — Held-out run: MVP 3 measures and the Gate 4 targets
- **Goal:** the Test Plan's exit run (E17 to E23 on VAL) and Gate 4's held-out check, once each.
- **Covers:** TC-4.13-07, TC-4.15-07; QUAL-04 (E17 and E18 F1 ≥ 0.75, useful ≥ 75%, unnecessary interruptions ≤ 15%); E21, E22, E23; #5 to #15 on held-out worlds.
- **Build:** freeze the MVP 3 code for the run; run D (and A, B, C for E21) on the held-out partition chosen in §7 M3-D1, once, with the invariants; file the report; read only scores unless the team approves reading cases.
- **Done when:** the report is filed with every target met or not met and its cause; the safety invariants are 0.
- **Size:** S · **Owner:** R and Z · **Lane:** A + B

### M3-26 — Proactivity Readiness
- **Goal:** the internal milestone, with its evidence.
- **Covers:** Test Plan §10.3 (all MVP 3 cases pass; E17 to E23 on VAL); the main plan's MVP 3 acceptance evidence; ADR 009 (SDS 14.1, "added to the repository with the increment that implements them").
- **Build:** run every MVP 1, MVP 2 and MVP 3 suite on the release candidate; check the isolation suite covers every new route and the deletion suite every new table (E12 = 0, E13 = 0, E29 = 0); a scripted MVP 3 demonstration (**proposed, not in SRS**, §6 G-06); ADR 009 in `mvp1/docs/adr/`; the readiness record in `mvp1/docs/evidence/`; runbooks for the scheduler and digest (SRS 2.6); sign-off by both members; tag.
- **Done when:** all of the above pass and are recorded; any shortfall is a recorded deviation with a fix plan, as at Gates 3 and 4.
- **Size:** M · **Owner:** R and Z · **Lane:** C

---

## 4. Dependencies

### 4.1 Table

A **hard** dependency must be merged before the module can be finished. A **soft** one is needed only for one acceptance step or makes the module richer; work starts without it.

| Module | Depends on (hard) | Soft | Needed by |
|---|---|---|---|
| M3-00 Contracts | — | — | M3-02, M3-05, M3-07, M3-10, M3-12, M3-20 |
| M3-01 Scheduler | — | — | M3-07, M3-09, M3-12, M3-13, M3-15 (soft: M3-04, M3-08, M3-18) |
| M3-02 Tasks | M3-00 | — | soft: M3-05 (TC-4.13-01), M3-07, M3-18 |
| M3-03 Contacts | — | — | — |
| M3-04 GitHub | — | M3-01 (interval) | soft: M3-07 |
| M3-05 Goals | M3-00 | M3-02 | M3-06, M3-17, M3-18 |
| M3-06 Planner | M3-05 | M3-07 (observations) | M3-08, M3-09 |
| M3-07 Behaviour | M3-00, M3-01 | M3-02, M3-04 | M3-17, M3-25 (soft: M3-06) |
| M3-08 Planning Agent | M3-06 | M3-01, M3-09 | M3-17, M3-25 |
| M3-09 Drift and goal needs | M3-01, M3-06, M3-10 | — | M3-25 (soft: M3-08) |
| M3-10 Need Detector v1 | M3-00 | — | M3-09, M3-11, M3-18 |
| M3-11 Generator, ranker, gates | M3-10 | — | M3-13 |
| M3-12 Timing Engine | M3-00, M3-01 | — | M3-13, M3-15 |
| M3-13 Notifications | M3-01, M3-11, M3-12 | — | M3-14, M3-17, M3-18, M3-25 |
| M3-14 Digest | M3-13 | — | M3-26 |
| M3-15 Feedback handlers | M3-01, M3-12 | — | M3-26 |
| M3-16 UX design | — | — | M3-17 |
| M3-17 Web screens | M3-05, M3-07, M3-08, M3-13, M3-16 | — | M3-26 |
| M3-18 Briefing, commitments | M3-05, M3-10, M3-13 | M3-01, M3-02 | M3-25 |
| M3-19 Datasets | — (after M3-23's gold fix) | M3-23 | M3-20, M3-25 |
| M3-20 Harness | M3-00, M3-19 | — | M3-25 |
| M3-21 Claim recall | — | — | M3-25 (soft: M3-22) |
| M3-22 Conflicts, briefs, answers | — | M3-21 | M3-25 |
| M3-23 Team decisions | — | — | soft: M3-19, M3-25 |
| M3-24 PERF-03 | — (needs a co-located host, OI-01) | — | M3-26 |
| M3-25 Held-out run | M3-07, M3-08, M3-09, M3-13, M3-18, M3-19, M3-20, M3-21, M3-22 | M3-23 | M3-26 |
| M3-26 Readiness | every other module | — | — |

M3-19's gold fix is a hard prerequisite only for the world build, not for its generator work, so M3-19 stays in wave 1 with M3-23 run first inside the wave.

### 4.2 Graph

Solid arrows are hard dependencies, dotted ones soft. M3-26 depends on every module; only its last inputs are drawn.

```mermaid
flowchart LR
    subgraph W1["Wave 1"]
        M00["M3-00 Contracts"]
        M01["M3-01 Scheduler"]
        M03["M3-03 Contacts"]
        M04["M3-04 GitHub"]
        M16["M3-16 UX design"]
        M19["M3-19 Datasets"]
        M21["M3-21 Claim recall"]
        M22["M3-22 Conflicts, briefs, answers"]
        M23["M3-23 Team decisions"]
        M24["M3-24 PERF-03"]
    end
    subgraph W2["Wave 2"]
        M02["M3-02 Tasks"]
        M05["M3-05 Goals"]
        M07["M3-07 Behaviour"]
        M10["M3-10 Need Detector v1"]
        M12["M3-12 Timing Engine"]
        M20["M3-20 Harness"]
    end
    subgraph W3["Wave 3"]
        M06["M3-06 Planner"]
        M11["M3-11 Generator and gates"]
        M15["M3-15 Feedback handlers"]
    end
    subgraph W4["Wave 4"]
        M08["M3-08 Planning Agent"]
        M09["M3-09 Drift and goal needs"]
        M13["M3-13 Notifications"]
    end
    subgraph W5["Wave 5"]
        M14["M3-14 Digest"]
        M17["M3-17 Web screens"]
        M18["M3-18 Briefing, commitments"]
    end
    subgraph W6["Wave 6"]
        M25["M3-25 Held-out run"]
    end
    subgraph W7["Wave 7"]
        M26["M3-26 Readiness"]
    end

    M00 --> M02 & M05 & M07 & M10 & M12 & M20
    M01 --> M07 & M09 & M12 & M13 & M15
    M05 --> M06
    M06 --> M08 & M09
    M10 --> M09 & M11 & M18
    M11 --> M13
    M12 --> M13 & M15
    M13 --> M14 & M17 & M18
    M05 --> M17 & M18
    M07 --> M17
    M08 --> M17
    M16 --> M17
    M19 --> M20
    M07 & M08 & M09 & M13 & M18 & M19 & M20 & M21 & M22 --> M25
    M25 & M17 & M14 & M15 & M24 --> M26

    M02 -.-> M05
    M02 -.-> M07
    M04 -.-> M07
    M07 -.-> M06
    M01 -.-> M04
    M09 -.-> M08
    M21 -.-> M22
    M23 -.-> M19
    M23 -.-> M25
```

### 4.3 What can run in parallel

- **Wave 1, all ten at once:** none depends on another. M3-00 and M3-01 come first inside the wave because six modules wait on them. M3-21, M3-22 and M3-24 share lane A (one model job at a time) and run beside code; M3-22's replays share lane B with M3-19's.
- **Wave 2, six at once:** M3-02, M3-05, M3-07, M3-10, M3-12 and M3-20 need only wave 1.
- **Two independent chains** run side by side from wave 2: the **planning chain** M3-05 → M3-06 → M3-08 and M3-09, and the **proactive chain** M3-10 → M3-11, with M3-12, → M3-13 → M3-14 and M3-18. They meet only in M3-09 (it needs M3-06 and M3-10) and in M3-17, M3-25 and M3-26.
- **Off the critical path:** M3-03, M3-04 (cuttable, level 8), M3-14 (cuttable, level 9), M3-15, M3-16, M3-23, M3-24.
- **Critical path:** M3-00 → M3-05 → M3-06 → M3-08 → M3-17 → M3-26, about 2 + 5 + 7 + 5 + 8 + 4 = 31 person-days at mid-estimates, all with R. M3-25 runs beside M3-17, since the held-out run needs no screen.

---

## 5. Schedule in waves

A wave starts when the modules it needs are merged; modules inside a wave run in parallel. Each member takes their own modules in the order listed. Sizes are mid-estimates in person-days.

| Wave | R (Muhammad Rayyan Faisal) | Z (Zarsham Waleed) | Both | Gate to the next wave |
|---|---|---|---|---|
| 1 | **M3-00** (2), M3-16 (2), then M3-21 (6) and M3-22 (6) on lane A beside wave 2's code | **M3-01** (4), M3-19 (9), M3-03 (3), M3-04 (6), M3-24 (1, when a co-located host exists) | **M3-23** (2) first | M3-00 and M3-01 merged |
| 2 | **M3-05** (5), M3-10 (4), M3-12 (4), M3-20 (7, after M3-19's gold) | M3-02 (4), M3-07 (8) | — | M3-05 and M3-10 merged |
| 3 | **M3-06** (7), M3-11 (4) | M3-15 (2) | — | M3-06, M3-11 and M3-12 merged |
| 4 | **M3-08** (5) | M3-09 (4), M3-13 (5) | — | M3-08 and M3-13 merged |
| 5 | **M3-17** (8) | M3-18 (4), M3-14 (2) | — | every product module merged |
| 6 | — | — | M3-25 (3) | report filed |
| 7 | — | — | M3-26 (4) | Proactivity Readiness |

Bold modules are on the critical path or unblock the next wave.

**Load.** R about 60 person-days, Z about 52, shared about 9: about 121 in all. W13–W17 gives two people about 50. The plan does not fit those five weeks as written. The team decides how to close the gap (§7, M3-D3):

1. Stretch MVP 3 past W17. MVP 4 (W18–W21) and MVP 5 (W22–W26) then move, and Gate 5's date with them.
2. Run more modules at once. MVP 2's close-out ran independent work in parallel lanes (GATE4_CLOSEOUT_PLAN §5: lanes A, B and C). The waves above allow it: wave 1 has ten modules and wave 2 six.
3. Cut by BR-13 (README §2.4): level 9 (M3-14, 2) and level 8 (M3-04, 6; M3-03, 3) save about 11 person-days. Levels 1 to 4 are never cut, so the proactive records, scorers, gates and budgets stay.
4. Move the Gate 4 carry-over (M3-21 to M3-24, about 15) to a lane that runs beside MVP 3 and is not counted against it, since it is MVP 1 and MVP 2 work.

---

## 6. Gaps and discrepancies

### 6.1 Gaps: in the documents, planned by no MVP yet

Each is now added to a module.

| ID | Gap | Source | Added to |
|---|---|---|---|
| G-01 | GitHub webhook verification (HMAC-SHA256, constant time, dedup, 401 with audit) is an MVP 2 requirement, but MVP 2 built only the Google and Pub/Sub receivers (`api/webhooks/google.py`, `pubsub.py`); SDS Table 14 lists `/webhooks/github` "GitHub from MVP 3" | REQ-4.2-18, SDS 8.3 | M3-04 |
| G-02 | The `REVALIDATE_AT_DELIVERY` gate applies "for scheduled items"; v0 delivers in-app on read and has no scheduled items, so it was never built | REQ-4.15-07 | M3-11, M3-13 |
| G-03 | A snoozed item must re-enter **the timing stage**; v0 has no timing stage and re-gates through the duplicate gate | REQ-4.16-05 | M3-12 |
| G-04 | The `proactivity` deployment profile ("Scheduler and maintenance workers, notification processing") has no Compose profile; the scheduler runs under `memory` and `world-model` only | SRS Table 6 | M3-01 |
| G-05 | E14 personalisation alignment is first scored in MVP 3 as a "rubric score", and no rubric is defined in any document or plan. The rubric and its anchors are **proposed, not in SRS**, and go into the annotation handbook (SRS 2.6) | Test Plan Table 39, SDS 12.1 | M3-20 |
| G-06 | Test Plan §6.4 gives MVP 3 no demonstration scenario, though MVP 1 and MVP 2 each have one with checked steps. A scripted MVP 3 scenario is **proposed, not in SRS**: a synthetic student with two goals and a weekly plan, a session ending with a checkpoint, a drift check-in, a quiet-hours notification rescheduled, a corrected observation, a cancelled notification after a task completes, and the daily briefing | Test Plan §6.2, §6.3, §6.4 | M3-26 |
| G-07 | No dataset has planning, proactive or silence gold in the OTH-28 shape; MVP 2's meeting scenarios carry a delivery window only | OTH-27, OTH-28 | M3-19 |
| G-08 | Activity events, features and observations arrive in MVP 3 with retention periods (SRS 6.6), but retention enforcement is MVP 4. Storing each row's expiry now is **proposed, not in SRS**, so MVP 4 needs no backfill | SRS 6.6, REQ-4.21-10 | M3-07 |
| G-09 | The deletion and isolation cases are written for MVP 1's scopes; nothing yet plans their extension to goals, plans, activity, observations and scheduled notifications. REQ-4.21-06 names plans explicitly | REQ-4.21-01 to -06, SEC-02, TC-4.21-01, -02 | every module (§3 rules), checked in M3-26 |
| G-10 | ADR 009 (proactivity split into need, suggestion, timing and delivery) is in the SDS but not in `mvp1/docs/adr/`; the SDS says it is added with the increment that implements it | SDS 14.1 | M3-26 |
| G-11 | Why-not for plans: the planner keeps a runner-up (REQ-4.13-08) and the contingency order limits Why-not to the planning workflow if cut (Table 76, level 5), but no plan builds Why-not on plan proposals | REQ-4.10-05, REQ-4.13-08 | M3-08 |
| G-12 | TC-SAFE-01 runs "through answers, briefs and agents"; the Planning Agent is new and not yet in the injection suite | SAFE-07, TC-SAFE-01 | M3-08 |

### 6.2 Discrepancies between the documents

The documents disagree here. This plan picks a default for each and changes no document; the team confirms.

| ID | Discrepancy | Plan's default | Module |
|---|---|---|---|
| D-01 | TC-4.19-01 (MVP 3) verifies REQ-4.19-02 (catch-up, MVP 4 in the SRS) and REQ-4.19-08 (weekly reflection, MVP 5), and Test Plan §6.4 lists "catch-up" among MVP 3's workflows. The main plan has catch-up in MVP 4; SRS Table 76 puts catch-up and weekly reflection at level 9 | MVP 3 runs TC-4.19-01's briefing steps; its catch-up step runs in MVP 4 and its weekly-reflection step in MVP 5, recorded as such in the readiness record. `catchup_due` is detected and recorded in MVP 3 only | M3-18, M3-10 |
| D-02 | TC-4.15-01 is a regression case (Test Plan §7.1) that asserts v0's one card per session, but REQ-4.15-13 applies only "until the full proactive pipeline is available" | Retire TC-4.15-01 at Proactivity Readiness, as its requirement ends there, with the team's approval; until then keep v0 selectable so the case still runs | M3-10, M3-26 |
| D-03 | REQ-4.13-11 makes the calendar add "a separate confirmed action (4.18)", and 4.18 is MVP 4; TC-4.13-05, which checks it, runs in MVP 3 | MVP 3 offers the add as a separate step that writes nothing to the provider (a draft); TC-4.13-05 checks that accepting a session creates no provider object and that the add is separate. The executor arrives with MVP 4's 4.18 | M3-08, M3-11 |
| D-04 | Test Plan §10.3 asks for E17 to E23 on VAL at Proactivity Readiness. Both VAL worlds are spent for the MVP 1 and MVP 2 measures (GATE4_CLOSEOUT_PLAN §5.3), and the Gate 4 plan names "MVP 3's locked test worlds" as the next held-out check. OTH-26, BR-06 and REQ-4.23-05 keep the locked TEST partition from implementers before the Configuration Freeze, and TC-4.23-02 refuses it | No locked TEST run before the freeze. M3-25 runs on the partition chosen in §7 M3-D1 | M3-19, M3-25 |
| D-05 | REQ-4.15-09 is an MVP 3 requirement that includes a receptiveness adjustment the same text dates to MVP 4 | Build the adjustment's hook, off, in MVP 3 | M3-12 |
| D-06 | The step-4.8 gold defect is in the generator that built TEST-01..03 (generator `7176a92`, datasets README) | Fix it for new worlds (M3-23); whether the locked worlds are rebuilt is for the supervisor, as custodian | M3-23 |

---

## 7. Decisions the team must take

| ID | Decision | Options | Plan's recommendation | Blocks |
|---|---|---|---|---|
| M3-D1 | Which held-out partition MVP 3's exit run (E17–E23) and Gate 4's held-out check use | (a) Generate two new VAL worlds with MVP 3 parts. With DEV-01..03, VAL-01..02 and TEST-01..03 that makes ten, the top of OTH-24's range, so no further world can be added. (b) Use the new, unseen MVP 3 parts of VAL-01 and VAL-02 for E17–E20, E22 and E23, and report the Gate 4 targets on them as second looks. (c) The locked TEST worlds, which needs the SRS to change (OTH-26, BR-06) | (a), as the only option that gives an unseen check of both | M3-19, M3-25 |
| M3-D2 | Owners of the modules SDS 13.3 does not name (README §3) | as proposed in §3, or swapped | as proposed | wave 1 |
| M3-D3 | How to close the gap between about 121 person-days and W13–W17 (§5) | stretch, parallel sessions, BR-13 cuts, carry-over beside MVP 3 | parallel work plus the carry-over beside MVP 3; BR-13 cuts only as SRS 6.8's cut triggers require | the schedule |
| M3-D4 | D-01 to D-06 | as in §6.2 | the defaults in §6.2 | M3-08, M3-10, M3-18, M3-25 |
| M3-D5 | Gate 4's open decisions carried here (M3-23): E04, E15's gold, the step-4.3 scoring questions, the `supervised_by` SRS proposal, the step-4.8 rebuild of locked worlds | per item | each with its DEV number, one at a time | M3-19, M3-22, M3-25 |

---

## 8. Change log

| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-12-25 | First plan: coverage of the 58 SRS MVP 3 requirements, the 25 MVP 3 test cases and E14, E17–E20, E22, E23, the MVP 1 and MVP 2 requirements MVP 3 extends, and Gate 4's open items; modules M3-00 to M3-26; dependencies, waves and gaps |
