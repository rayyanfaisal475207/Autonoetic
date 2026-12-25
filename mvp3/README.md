# Autonoetic — MVP 3: Goals, Behaviour and Proactivity

| Field | Value |
|---|---|
| Status | **Plan v0.1**, 25 December 2026. Proposed by Muhammad Rayyan Faisal, for Zarsham Waleed to review. No module has started; work is scheduled module by module after Gate 4 closes |
| Requirements, design and tests | [`MD/Autonoetic_SRS_v1.4.docx`](../MD/Autonoetic_SRS_v1.4.docx), [`MD/Autonoetic_SDS_v1.1.docx`](../MD/Autonoetic_SDS_v1.1.docx) and [`MD/18080_Autonoetic_Test_Plan_v1.1.docx`](../MD/18080_Autonoetic_Test_Plan_v1.1.docx). They are the final scope. Where this plan and those documents differ, the documents win and this plan is corrected |
| Implementation authority | [`Autonoetic_Updated_Implementation_Plan.md`](../Autonoetic_Updated_Implementation_Plan.md): *MVP 3*, *Behaviour Observation Architecture*, *Proactivity and Notification Architecture*, *Feedback and Learning Loop*, *Secondary Evaluated Workflow*, *Demonstration Workflows* and *Goal Planning and Actions* |
| Builds on | [`mvp1/README.md`](../mvp1/README.md), [`mvp2/README.md`](../mvp2/README.md), [`mvp2/REMAINING_WORK_PLAN.md`](../mvp2/REMAINING_WORK_PLAN.md) and [`mvp2/GATE4_CLOSEOUT_PLAN.md`](../mvp2/GATE4_CLOSEOUT_PLAN.md) (§5.3, the 17 targets at the close of Gate 4) |
| Schedule | Project weeks **W13–W17** (SRS Table 75, SDS Table 23). The work plan schedules by dependency waves, not by dates |
| Readiness milestone | **Proactivity Readiness**, an internal milestone with no specification gate of its own; it supports Gate 5 and the secondary evaluated workflow (SRS 6.8, main plan) |
| The plan | [`WORK_PLAN.md`](WORK_PLAN.md): coverage, modules M3-00 to M3-26, dependencies, waves and gaps |

**Status labels used in both files.** **Final** means taken from the SRS, SDS, Test Plan or main plan. **Proposed, not in SRS** means this plan adds it and the team must approve it. **Open** means nobody has decided it yet. **(P)** marks a provisional SRS value, calibrated on DEV and VAL data and frozen at the Configuration Freeze.

The SRS and SDS stay as they are. This plan edits neither: any requirement change it finds goes to the team first ([WORK_PLAN.md §6](WORK_PLAN.md#6-gaps-and-discrepancies)).

---

## 1. What MVP 3 is for

The SRS gives MVP 3 one outcome: **goals, behaviour and proactivity** (Planning Agent, separate need, timing and suggestion stages), in W13–W17, ending at Proactivity Readiness (SRS Table 75). The main plan says what the user gets:

> The user can create goals with milestones and completion conditions, receive grounded plan proposals and proactive assistance, understand why suggestions appear, and control timing and frequency.

MVP 3 delivers the **secondary evaluated workflow**, proactive goals, deadlines and work planning (SRS 1.4, 4.13). MVP 2 delivered the primary one, meeting and project preparation. With MVP 3 the research comparison gets its condition **D**, the full system with proactivity (SDS Table 21), which MVP 2 could not run (MVP 2 plan, A18).

### 1.1 After MVP 3, a synthetic user can

- create a goal, or confirm one proposed by extraction or by a skippable onboarding interview of 5 to 10 questions, and see it stay a draft until they confirm it and its completion condition (REQ-4.13-01, -02, -04);
- ask the Planning Agent to break a goal into milestones, which stay proposed until confirmed (REQ-4.13-03);
- get a weekly plan, or press "Plan my week", and see sessions of 45 to 120 minutes (P) placed around their calendar, quiet hours and deadlines, each with its reasons and evidence, with a runner-up plan, and with infeasible milestones reported with the shortfall in hours (REQ-4.13-05 to -10);
- accept, edit or reject each session; nothing reaches their calendar from a plan (REQ-4.13-11, -16);
- report checkpoints (done, partly, not done, skip) when a session ends or a milestone falls due, and see an overdue item asked about, never marked complete (REQ-4.13-12, -13);
- be offered a check-in when a goal drifts, and see two goals that compete for the same time shown with a suggested resolution (REQ-4.13-14, -15);
- connect Google Tasks (read-only), Google Contacts and a GitHub App on chosen repositories (REQ-4.6-01 to -07);
- see neutral, time-bounded behaviour observations such as a preferred work window, with their support and confidence, and correct, suppress or delete each (REQ-4.14-01 to -11);
- receive suggestions from a pipeline whose need, suggestion, timing and delivery stages each record their own decision (REQ-4.15-01 to -17), within the budgets of their notification mode and outside their quiet hours (REQ-4.16-02, -03);
- trust that a scheduled notification survives a restart, is sent once, and is cancelled when its state changes (REQ-4.16-04, -06, -07, -08);
- turn on an optional email digest that goes only to themselves (REQ-4.16-09, SAFE-06);
- get a daily briefing at a set time or on demand, every item cited (REQ-4.19-01), and track commitments to the end, with reminders only through the proactive gates (REQ-4.19-04, -05).

### 1.2 What it proves (Proactivity Readiness)

The main plan's acceptance evidence for MVP 3, and the Test Plan's exit criteria (§6.4, §10.3):

- Need correctness, timing appropriateness and suggestion usefulness are scored separately (E17, E18, E19), each from its own records (REQ-4.15-17).
- Every proactive suggestion cites evidence and records its component confidence.
- Quiet hours, source permissions, duplicates, conflicts and resolved-state cancellation are enforced.
- Behaviour observations expose their support and can be corrected, suppressed or deleted.
- One feedback type cannot change another subsystem (REQ-4.17-03).
- Planning produces explicit checkpoints and a user-confirmed done condition.
- All MVP 3 test cases pass, and **E17 to E23 are measured on VAL** (Test Plan §10.3). The safety invariants stay at 0.

---

## 2. Scope

### 2.1 In MVP 3 (Final)

From SRS Table 75 and §2.2 of the SDS (Table 1: "MVP 3 … 4.6, 4.13 to 4.17, 4.19, 4.22 (Planning Agent)"), the main plan's MVP 3 build scope and Test Plan §6.4:

| Area | SRS | SDS component | Test Plan |
|---|---|---|---|
| Goals, planning and checkpoints, Planning Agent | 4.13 (REQ-4.13-01 to -17), BR-02, 4.22 (Planning Agent role) | C21, C22, 5.1.11, 5.3.6, 6.5.1 | TC-4.13-01 to -07; E22, E23 |
| Behaviour observation | 4.14 (REQ-4.14-01 to -11), SAFE-05 | C37, 5.1.12 | TC-4.14-01 to -05; E14 |
| Proactive pipeline: need, suggestion, timing, delivery | 4.15 (REQ-4.15-01, -03, -04, -05, -08, -09, -11; MVP 1's v0 rules carried forward) | C23 to C25, 5.1.13, 5.3.4 | TC-4.15-05 to -07; E17 to E20 |
| Notifications and insight feed | 4.16 (REQ-4.16-02, -03, -04, -06 to -09), SAFE-09, PERF-05 | C26, 5.1.14 | TC-4.16-02 to -05, TC-PERF-05 |
| Typed feedback handlers | 4.17 (REQ-4.17-03, -06) | C27, 5.1.15 | TC-4.17-02 (regression with the new types) |
| Additional connectors: Tasks read, Contacts, GitHub | 4.6 (REQ-4.6-01 to -07) | C32, 5.1.10 | TC-4.6-01 to -03 |
| Demonstration workflows: daily briefing, commitment tracking | 4.19 (REQ-4.19-01, -04, -05) | C36, C18, C22 | TC-4.19-01, -02 |
| Screens: Goals, Plans, Insights, Observations | SRS 3.1 Table 12 | SDS 8.1 Table 12, Figure 24 (plan-proposal wireframe) | TC-QUAL-03 (axe, keyboard) |
| Deployment profile `proactivity` | SRS Table 6: scheduler and maintenance workers, notification processing | SDS 11 | TC-QUAL-06 |
| Email to the account holder (digest) | SRS 3.3 (SMTP relay, MVP 3), 3.4 | C26 | TC-4.16-05 |

### 2.2 Carried into MVP 3 from MVP 1 and MVP 2

Gate 4 closed with targets still open (GATE4_CLOSEOUT_PLAN §5.3). The close-out plan names them as the first items for MVP 3, measured on held-out worlds, with the model staying Qwen3.5-4B (round 8, `gate4-r8-9b-vs-4b`):

- **not met:** answer forbidden claims (#10), E09 (#11), E05 (#12), E11 (#13), E21 correctness and traceability (#14, #15), E04 (#16, policy-bound by REQ-4.8-03, decision D7), E15 (#17, gold to be revisited, decision D8);
- **met on DEV only:** E10 false-premise correction and obsolete use (#7, #8), and claim F1 on a new persona (#9), where extraction recall is the loss;
- **re-accepted, to re-measure in MVP 3:** PERF-03 first-token p95 (#4), with the backend next to the model;
- **for the team:** the gold defect of step 4.8 (a calendar event stated only at its final time), which the generator would copy into any new world, and step 4.3's two scoring questions.

Planned in [WORK_PLAN.md](WORK_PLAN.md) modules M3-21 to M3-25.

### 2.3 Not in MVP 3 (Final)

From the SRS MVP column:

- **MVP 4:** safe actions (4.18), so a plan session reaches the calendar only through MVP 4's confirmed action; Jira (REQ-4.6-08); receptiveness in the Timing Engine (REQ-4.15-09); Web Push, only if validation shows a need (REQ-4.16-10); the catch-up summary (REQ-4.19-02); OCR; extension integration; export; period, all-data and account deletion; retention enforcement (REQ-4.21-10).
- **MVP 5:** research discovery (REQ-4.19-06, -07), weekly reflection (REQ-4.19-08), trust calibration as an evaluated measure (E16), goal and checkpoint progress in the pilot (E24), the counterfactual audit (E30), the Configuration Freeze and the locked TEST run.
- **Out of scope (SRS 6.9):** learned need, timing, ranking or drift models unless they beat the transparent rules on validation data; psychological profiling; sending email to anyone but the account holder.

### 2.4 Contingency (BR-13)

If MVP 3 runs short, scope is cut in the SRS order (Table 76), lowest level first:

1. Level 9: the email digest (M3-14).
2. Level 8: GitHub (M3-04), then Contacts (M3-03), as the SRS orders the deferrals ("Defer: Jira, then GitHub, then Contacts"). Tasks read (M3-02) is not in that list and stays.
3. Level 6: drift by the inactivity rule only (part of M3-09).
4. Level 5: Why-not limited to the planning workflow (part of M3-08).

Level 4, the separate proactivity evaluation with its records, scorers, gates and budgets, is always kept, with timing by rules only.

---

## 3. Team

Two members (SRS AS-07), each reviewing the other's changes (SDS 13.3). The owners in the work plan follow the SDS design areas where the SDS names one: Zarsham Waleed for connectors (Tasks, Contacts, GitHub), data and datasets, and deployment and operations; Muhammad Rayyan Faisal for planning, proactivity, models and evaluation, and the web experience. Behaviour observation, the notification service, the digest, the daily briefing and commitment tracking are not named in SDS 13.3; the plan proposes owners for them to balance the load. These are **proposed, not in SRS**, and confirmed at the start of MVP 3.

## 4. Rules carried over

- Synthetic data only (ADR 004); English only (SRS 2.5, constraint 12).
- One code base (ADR 001): MVP 3 code goes under `mvp1/` like MVP 2's; this folder holds the plan only.
- Tables arrive with the increment that first needs them (ADR 007, SDS 14.1); migrations are forward-only (OTH-05).
- Contracts first: Pydantic models generate OpenAPI 3.1, JSON Schema and the TypeScript client, and CI fails on drift (QUAL-07).
- Every tunable value is read from versioned configuration (SRS 2.5, constraint 11), and every model-facing change sits behind a setting until its DEV number improves (GATE4_CLOSEOUT_PLAN §2).
- Tune on DEV only. A held-out world is run once. A missed target is reported with its cause, never re-labelled.
